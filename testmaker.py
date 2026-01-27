# System imports
import argparse
import json
import copy
from string import Template
from collections import OrderedDict
import os
import sys
# local imports
import config
from itertools import combinations


# new template files can be created in Qualtrics by creating a
# question with your specifications and exporting the survey file
# json_filename = "combined-template.json"
json_filename = "combined-template.json"
save_as = "output-survey.qsf"
# audio templates should not be changed
audio_html_template = "audio_template.html"
video_html_template = "video_template.html"
play_button = "play_button.html"
useVideo = False

# load JSON template from file
def get_basis_json():
    with open(json_filename, encoding='utf8') as json_file:
        return json.load(json_file)

# standard audio player for all question types except MUSHRA
def get_player_html(url):
    with open(audio_html_template) as html_file:
        return Template(html_file.read()).substitute(url=url)

# standard video player for all question types except MUSHRA
def get_video_player_html(url, qid):
    with open(video_html_template) as html_file:
        return Template(html_file.read()).substitute(url=url, qid=qid)

# audio player with only play/pause controls for MUSHRA tests
# to prevent participants identifying hidden reference by duration
def get_play_button(url, n): # player n associates play button with a specific audio
    with open(play_button) as html_file:
        return Template(html_file.read()).substitute(url=url, player=n)

def format_bws_urls(file):
    with open(file, encoding="utf8") as f:
        split = lambda x: x.strip().split(' ', 1)
        urls = []
        names = []
        idx_dict = {}
        for line in f:
            if not line.strip():
                continue
            name, url = split(line)
            if name not in idx_dict:
                idx_dict[name] = len(urls)
                urls.append([url])
                names.append([name])
            else:
                urls[idx_dict[name]].append(url)
                names[idx_dict[name]].append(name)
        
        return urls, names

# makes lists of formatted urls from the filenames in the config file
def format_urls(question_type, file_1, file_2=None, file_3=None, file_4=None):
    if question_type == 'bws':
        return format_bws_urls(file_1)
    with open(file_1) as f1:
        try:
            with open(file_2) as f2: # only -ab & -abc have >1 url file
                # helper lambda saves some code later on "gf" means get first
                gf = lambda x: x.split()[1]
                if question_type == 'ab': # returns list of url pairs
                    return [(gf(line1),gf(line2))for line1, line2 in zip(f1,f2)], []
                elif question_type == 'abc':
                    with open(file_3) as f3: # returns list of url trios & empty list
                        return [(gf(line1),gf(line2),gf(line3))
                                for line1, line2, line3 in zip(f1, f2, f3)], []
                
        except:
            if question_type == 'mos' or question_type == 'trs' or question_type == 'trs_video':
                return [l for l in f1], []
            elif question_type == 'mc':
                names, urls = zip(*(l.replace('\n','').split(' ', 1)  for l in f1))
                return urls, names
            elif question_type == 'mushra': # returns test & reference url lists
                lines = f1.readlines()
                # make ref audio urls to embedded in the question text
                ref_url_list =  [os.path.join(config.mushra_root,
                                config.mushra_ref_folder,
                                line.replace("\n", ""))for line in lines]
                # creates list containing sets of urls which vary only by folder name
                test_url_list = [[os.path.join(config.mushra_root,
                                folder, line.replace("\n", ""))
                                for folder in config.mushra_folders]
                                for line in lines]
                return test_url_list, ref_url_list

# load sentences from text file, to be embedded into MC question text
def get_sentences(sentence_file):
    lines = open(sentence_file, encoding="utf8").readlines()
    return {line.split(' ', 1)[0] : line.split(' ', 1)[1].replace('\n', '') for line in lines}

# make a new question using basis question and urls
def make_question(qid, urls, basis_question,question_type,
                  question_function, question_text):
    new_q = copy.deepcopy(basis_question)
    # Set the survey ID
    new_q['SurveyID'] = config.survey_id
    # Change all the things that reflect the question ID
    new_q['Payload'].update({'QuestionID' : f'QID{qid}',
                                   'DataExportTag' : f'QID{qid}',
                                   'QuestionDescription' : f'Q{qid}:{question_type}',
                                   'QuestionText': question_text})
    new_q.update({'PrimaryAttribute' : f'QID{qid}',
                        'SecondaryAttribute' : f'QID{qid}: {question_type}' })

    if question_type == 'Timing':
        return new_q
    
    if useVideo:
        new_q['Payload']['QuestionJS'] = new_q['Payload']['QuestionJS'].replace('play_button',f'play_button{qid}')
        new_q['Payload']['QuestionJS'] = new_q['Payload']['QuestionJS'].replace('video',f'video{qid}')

    try: 
        if question_type == 'bws':
            if config.bws_samples_per_question < len(urls):
                    # Greedy set-cover: pick subsets of size k that cover the most yet-uncovered pairs
                    idxs = list(range(len(urls)))
                    all_pairs = set(combinations(idxs, 2))
                    subsets = list(combinations(idxs, config.bws_samples_per_question))
                    covered = set()
                    question_list = []
                    while covered != all_pairs and subsets:
                        # choose subset that covers the most new pairs
                        best = max(subsets, key=lambda s: len(set(combinations(s,2)) - covered))
                        new_pairs = set(combinations(best,2))
                        covered |= new_pairs
                        sub_urls = [urls[i] for i in best]
                        q_variant = copy.deepcopy(new_q)
                        q_variant = question_function(q_variant, sub_urls, qid)
                        question_list.append(q_variant)
                        subsets.remove(best)
                    return question_list
            
            elif config.bws_samples_per_question > len(urls):
                raise ValueError(f"Not enough URLs for BWS question {qid}: \
                                 required {config.bws_samples_per_question}, \
                                 got {len(urls)}")
            else:
                question_function(new_q, urls, qid)
        else:
            question_function(new_q, urls, qid)
    except TypeError:
        pass
    return new_q

# handler function for ab/abc questions
def ab_q(new_q, urls, qid=None):
    choice_template = new_q['Payload']['Choices']['1']# make choice template
    # empty 'Choices' so flexible number can be added using Choice template
    new_q['Payload']['Choices'] = {}
    for i, url in enumerate(urls):
        choice = copy.deepcopy(choice_template)
        player_html = get_player_html(url) # add audio player as choice
        player_html = player_html.replace("audioX",f"QID{qid}_audio{i+1}")
        choice['Display'] = player_html
        new_q['Payload']['Choices'][f'{i+1}'] = choice
    return new_q

# handler function for mushra questions
def mushra_q(new_q, urls, qid):
    choice_template = new_q['Payload']['Choices']['1']# make choice template
    # empty 'Choices' so flexible number can be added using Choice template
    new_q['Payload']['Choices'] = {}
    for i, url in enumerate(urls):
        choice = copy.deepcopy(choice_template)
        audio_id = (qid-1)*len(urls)+i+qid # unique int id for every sample
        choice['Display'] = get_play_button(url, audio_id) # add audio player as choice
        new_q['Payload']['Choices'][f'{i+1}'] = choice
        # set the choice logic to require that 1+ audio samples are rated == 100
        (new_q['Payload']
              ['Validation']
              ['Settings']
              ['CustomValidation']
              ['Logic']
              ['0']
              [f'{i}']).update({ # update logic settings with Q & A numbers
                    'QuestionID' : f"QID{qid}",
                    'QuestionIDFromLocator' : f"QID{qid}",
                    'ChoiceLocator' : f"q://QID{qid}/ChoiceNumericEntryValue/{i+1}",
                    'LeftOperand' : f"q://QID{qid}/ChoiceNumericEntryValue/{i+1}"})
    return new_q

# handler function for bws questions
def bws_q(new_q, urls, qid=None):
    choice_template = new_q['Payload']['Choices']['1']# make choice template
    # empty 'Choices' so flexible number can be added using Choice template
    new_q['Payload']['Choices'] = {}
    for i, url in enumerate(urls):
        choice = copy.deepcopy(choice_template)
        player_html = get_player_html(url) # add audio player as choice
        player_html = player_html.replace("audioX",f"QID{qid}_audio{i+1}")
        choice['Display'] = player_html
        new_q['Payload']['Choices'][f'{i+1}'] = choice
    return new_q

# make n new blocks according to the survey_length
def make_blocks(num_questions, basis_blocks, qinitial):
    new_blocks = basis_blocks
    block_elements = []
    for i in range(qinitial,qinitial+num_questions):
        block_element = OrderedDict()
        block_element['Type'] = 'Question'
        block_element['QuestionID'] = f'QID{i}'
        block_elements.append(block_element)
    new_blocks['Payload'][0]['BlockElements'] = block_elements

    return new_blocks

# make n new blocks according to the survey_length
def make_multiple_blocks(num_questions_per_block, basis_blocks, qinitial, num_blocks):

    new_blocks = basis_blocks

    qcounter = qinitial
    for j in range(num_blocks):

        block_elements = []
        for i in range(qcounter,qcounter+num_questions_per_block):
            block_element = OrderedDict()
            block_element['Type'] = 'Question'
            block_element['QuestionID'] = f'QID{i}'
            block_elements.append(block_element)

        new_block = {}
        new_block['BlockElements'] = block_elements
        new_block['Type'] = "Standard"
        new_block["Description"] = f"Block {j+1}"
        new_block["ID"] = new_blocks['Payload'][0]["ID"] + f"_{j+1}"

        if j>0: # create new blocks
            new_blocks['Payload'].append(new_block)
        else:
            new_block['Type'] = "Default"
            new_block["ID"] = new_blocks['Payload'][0]["ID"]
            new_blocks['Payload'][0] = new_block
        
        # print(new_blocks['Payload'][j])
        qcounter += num_questions_per_block

    return new_blocks
    

# sets the survey ID for any object which needs it
def set_id(obj):
    obj['SurveyID'] = config.survey_id
    return obj

def main():
    parser = argparse.ArgumentParser() # add question types
    parser.add_argument("-ab", action='store_true',
                        help="make A/B questions (like preference test)")
    parser.add_argument("-abc", action='store_true',
                        help="make A/B/C questions (like preference test)")
    parser.add_argument("-mc", action='store_true',
                        help="make multiple choice questions"
                        "(like error detection)")
    parser.add_argument("-trs", action='store_true',
                        help="make transcription questions (with text field)")
    parser.add_argument("-trs_video", action='store_true',
                        help="make transcription questions (with text field)")
    parser.add_argument("-mushra", action='store_true',
                        help="make MUSHRA questions with sliders")
    parser.add_argument("-mos", action='store_true',
                        help="make Mean Opinion Score questions with sliders")
    parser.add_argument("-bws", action='store_true',
                        help="make Best-Worst Scaling questions")
    parser.add_argument("-name", dest='survey_name', default='survey_name', help="survey name")
    parser.add_argument("-qinitial", dest='qinitial', default='1', help="question counter initial value")
    parser.add_argument("-nblocks", dest='nblocks', default='1', help="number of blocks")
    parser.add_argument("-num_questions_per_page", dest='num_questions_per_page', default='1', help="number of questions per page")
    parser.add_argument("-add_timing_question", action='store_true', help="add a timing question in the end of every page")

    args = parser.parse_args()
    survey_name = args.survey_name
    qinitial = int(args.qinitial)
    nblocks = int(args.nblocks)
    num_questions_per_page = int(args.num_questions_per_page)
    add_timing_question = args.add_timing_question

    del args.add_timing_question

    # get only args which were specified on command line
    args = [key for key, value in vars(args).items() if value==True]

    # store the arguments passed to format_urls() when executed
    argument_dict = {'ab':[config.ab_file1, config.ab_file2],
                     'abc':[config.abc_file1, config.abc_file2, config.abc_file3],
                     'mc':[config.mc_file],
                     'trs':[config.trs_file],
                     'trs_video':[config.trs_video_file],
                     'mushra':[config.mushra_files],
                     'mos':[config.mos_file],
                     'bws': [config.bws_file],
                     }
    # create a dictionary with key=command line arg & value= output of format_urls()
    # function's arguments are taken from argument_dict

    url_dict = {arg:format_urls(arg, *argument_dict[arg]) for arg in args}

    # format_urls() returns tuple of urls & anything else that's embedded in question
    # (for MC & trs it's the sentence text, for MUSHRA it's the reference URL)
    # split dictionary value tuples into keyyed subdictionary
    for key, value in url_dict.items():
        url_dict[key] = {'urls' : value[0], 'extra':value[1]}

    # get sentences from file to embed in multiple choice questions
    mc_sentences = get_sentences(config.mc_sentence_file)

    # get json to use as basis for new questions
    basis_json = get_basis_json()
    elements = basis_json['SurveyElements']

    # Set the survey ID in all survey_elements
    elements = list(map(set_id, elements))


    # get question template blocks from elements JSON
    # element order is survey-dependent- check if you're using a new template
    basis_question_dict = {'ab': elements[13],
                           'mc': elements[9],
                           'trs':elements[12],
                           'trs_video':elements[15],
                           'abc': elements[14],
                           'mushra': elements[10],
                           'mos':elements[11],
                           'bws': elements[17],
                           'timing':elements[16]}

    print(elements[16])
    # update multiple choice answer text in template to save computation
    (basis_question_dict['mc']['Payload']['Choices']
                        ['1']['Display']) = config.mc_choice_text[0]
    (basis_question_dict['mc']['Payload']['Choices']
                        ['2']['Display']) = config.mc_choice_text[1]
    # and bws labels
    (basis_question_dict['bws']['Payload']['Answers']
                        ['1']['Display']) = config.bws_choice_text[0]
    (basis_question_dict['bws']['Payload']['Answers']
                        ['2']['Display']) = config.bws_choice_text[1]

    # turn off answer order randomisation for MC questions (ie Yes/No)
    # comment out these 2 lines to add randomisation
    d = basis_question_dict['mc']['Payload']
    basis_question_dict['mc'].update({'Payload': {i:d[i] for i in d if i!='Randomization'}})

    # turn off answer order randomisation for AB questions (ie A/B)
    # comment out these 2 lines to add randomisation
    d = basis_question_dict['ab']['Payload']
    basis_question_dict['ab'].update({'Payload': {i:d[i] for i in d if i!='Randomization'}})

    # get basic survey components from elements JSON
    basis_blocks = elements[0]

    print('J, basis blocks')
    print(basis_blocks)

    basis_flow = elements[1]
    rs = elements[7]
    basis_survey_count = elements[8]

    # store question text set in config.py, add an audio player where required
    q_text_dict = { 'ab': config.ab_question_text,
                    'abc': config.ab_question_text,
                    'mc': f"{config.mc_question_text} Sentence: <em>\
                            {'$sentence'}{get_player_html('$urls')}</em>",
                    'trs': f"{config.trs_question_text}\
                             {get_player_html('$urls')}",
                    'trs_video': f"{get_video_player_html('$urls', '$qid')}\
                            {config.trs_question_text}",
                    'mushra': f"{config.mushra_question_text}\
                                {get_play_button('$ref_url', '$ref_id')}",
                    'mos': f"{config.mos_question_text}\
                             {get_player_html('$urls').replace('audioX', 'QID${qid}_audio1')}",
                    'bws': config.bws_question_text }
    print('B')
    print(get_player_html('$urls'))
    # keys=question types and values= functions for making questions
    handler_dict = {'ab': ab_q,
                    'abc': ab_q,
                    'mc': None,
                    'trs': None,
                    'trs_video': None,
                    'mushra': mushra_q,
                    'mos': None,
                    'bws': bws_q}

    # create list to store generated question blocks
    questions = []

    # create counters to use when indexing optional lists
    q_counter = qinitial # qualtrics question numbering starts at 1
    mc_counter = 0
    mushra_counter = 0

    flow = basis_flow
    
    for arg in args:
        print('C')
        print(arg)
        # print('CC')
        # print(url_dict[arg]['urls'])
        for n, url_set in enumerate(url_dict[arg]['urls']): # for each url set for that question type
            # get MUSHRA reference url if the current flag == -mushra
            ref_url = url_dict['mushra']['extra'][mushra_counter] if arg == 'mushra' else None
            # get MC sentence if the current flag == -mc
            sentence = mc_sentences[url_dict['mc']['extra'][mc_counter]] if arg == 'mc' else None
            mushra_ref_id = n*(len(url_set)+1) # unique id for every ref sample
            # embed required url or sentence into the question text
            text = Template(q_text_dict[arg]).substitute(ref_url=ref_url,
                                                         ref_id=mushra_ref_id,
                                                         urls=url_set,
                                                         sentence=sentence,
                                                         qid=str(q_counter)
                                                         )
            if arg == 'ab': # create embedded data for ab question
                qid = f'QID{q_counter}'
                embedded_data = {"Description": qid+"_count1",
                                "Type":"Recipient",
                                "Field": qid+"_count1",
                                "VariableType":"Ordinal",
                                "DataVisibility":[]
                }
                flow['Payload']['Flow'][1]['EmbeddedData'].append(embedded_data)
                embedded_data2 = copy.deepcopy(embedded_data)
                embedded_data2["Description"] = qid+"_count2"
                embedded_data2["Field"] = qid+"_count2"
                flow['Payload']['Flow'][1]['EmbeddedData'].append(embedded_data2)

            if arg == 'mos':  # create embedded data for mos question
                qid = f'QID{q_counter}'
                embedded_data = {"Description": qid+"_count1",
                                 "Type": "Recipient",
                                 "Field": qid+"_count1",
                                 "VariableType": "Ordinal",
                                 "DataVisibility": []
                                 }
                flow['Payload']['Flow'][1]['EmbeddedData'].append(
                    embedded_data)

            if arg == 'bws': # create embedded data for bws question
                qid = f'QID{q_counter}'
                for i in range(config.bws_samples_per_question):
                    embedded_data = {"Description": qid + f"_count{i + 1}",
                                    "Type":"Recipient",
                                    "Field": qid + f"_count{i + 1}",
                                    "VariableType":"Ordinal",
                                    "DataVisibility":[]
                    }
                    flow['Payload']['Flow'][1]['EmbeddedData'].append(embedded_data)

            # make a new question and add it to the list of questions
            curr_question = make_question(
                                # question number (starting at 1)
                                qid=q_counter,
                                # set of audio urls
                                urls=url_set,
                                # template for that question type
                                basis_question=basis_question_dict[arg],
                                question_type=arg,
                                # handler function for that question type
                                question_function=handler_dict[arg],
                                question_text=text  # as set above
                                )
            if type(curr_question) is list:
                questions.extend(curr_question)
            else:
                questions.append(curr_question)

            q_counter += 1
            # increment these counters when a question of that type is created
            # except for the last question (to prevent IndexError)
            mc_counter += (1 if arg == 'mc' and
                           mc_counter+1 < len(url_dict['mc']['urls']) else 0)
            mushra_counter += (1 if arg == 'mushra' and
                               mushra_counter+1 < len(url_dict['mushra']['urls']) else 0)
            
            # Add a timing question in the end of every page (hidden n+1th question)
            if ( n % num_questions_per_page == num_questions_per_page-1 ) and (add_timing_question):
                
                # make a new question and add it to the list of questions
                questions.append(make_question(
                    # question number (starting at 1)
                    qid=q_counter,
                    # set of audio urls
                    urls='',
                    # template for that question type
                    basis_question=basis_question_dict['timing'],
                    question_type='timing',
                    # handler function for that question type
                    question_function='',
                    question_text='Timing'  # as set above
                ))

                q_counter += 1


    # survey_length is determined by number of questions created
    survey_length = len(questions)

    print('E, number of questions:')
    print(len(questions))

    # Create all the items in survey elements, with helper function where doing so is not trivial
    if nblocks==1:
        num_questions_per_block = survey_length
        blocks = make_blocks(survey_length, basis_blocks, qinitial)
    else:
        assert (survey_length % nblocks) == 0
        num_questions_per_block = int(survey_length/nblocks)
        blocks = make_multiple_blocks(num_questions_per_block, basis_blocks, qinitial, nblocks)

    flow['Payload']['Properties']['Count'] = survey_length
    survey_count = basis_survey_count
    survey_count['SecondaryAttribute'] = str(survey_length)

    basis_SO = elements[3]
    if add_timing_question:
        basis_SO['Payload']["QuestionsPerPage"] = str(num_questions_per_page + 1)
    else:
        basis_SO['Payload']["QuestionsPerPage"] = str(num_questions_per_page)
    elements[3] = basis_SO

    # add all the created elements together
    elements = [blocks, flow] + elements[2:7]  + questions + [rs]

    # Add the elements to the full survey
    # Not strictly necessary as we didn't do deep copies of elements
    out_json = basis_json
    out_json['SurveyElements'] = elements

    out_json["SurveyEntry"]["SurveyName"]= survey_name

    print(f'Generated survey with {survey_length} questions')
    print(f"Number of blocks: {nblocks}")
    print(f"Number of questions per block: {num_questions_per_block}")
    if add_timing_question:
        print(f"Number of questions per page: {num_questions_per_page} + 1 timing question")
        print(f"Number of pages: {int(num_questions_per_block / (num_questions_per_page+1))}")
    else:
        print(f"Number of questions per page: {num_questions_per_page}")
        print(f"Number of pages: {int(num_questions_per_block / num_questions_per_page)}")

    with open(save_as, 'w+') as outfile:
        json.dump(out_json, outfile, indent=4)#, encoding='utf8')

if __name__ == "__main__":
    main()
